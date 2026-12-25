# `script chains impact`

Moved in spec 171's slice 9 (S-171-21). Its walk is [`show`](script_chains_show.md)'s, whose page lists the reader's cases and fixes. The JSON is one
object with `ok`, `command`, `rows` and `notes`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_chain_views.py::test_s086_4_impact_prints_only_what_holds_most_held_first_then_held_direct_then_the_reference` | `tests/test_chain_views.py::test_s086_4_impact_prints_only_what_holds_most_held_first_then_held_direct_then_the_reference` |
| `tests/test_chain_views.py::test_s086_4_impact_orders_a_tie_by_the_reference_numerically_and_prints_nothing_with_no_weight` | `tests/test_chain_views.py::test_s086_4_impact_orders_a_tie_by_the_reference_numerically_and_prints_nothing_with_no_weight` |
| `tests/test_chain_views.py::test_s086_4_repo_reads_every_open_issue_past_the_first_page_as_a_start` | `tests/test_chain_views.py::test_s086_4_repo_reads_every_open_issue_past_the_first_page_as_a_start` |
| `tests/test_chain_views.py::test_s086_4_repo_adds_its_issues_beside_a_reference_and_trusts_as_an_origin` | `tests/test_chain_views.py::test_s086_4_repo_adds_its_issues_beside_a_reference_and_trusts_as_an_origin` |
| `tests/test_chain_views.py::test_s086_7_the_views_make_only_reads_through_gh` | `tests/test_chain_views.py::test_s086_7_the_views_make_only_reads_through_gh` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1575, what holds the most back (S-086-4) | `tests/test_chain_views.py::test_s086_4_impact_prints_only_what_holds_most_held_first_then_held_direct_then_the_reference` |
| #3112, `--repo` read past its first page | `tests/test_chain_views.py::test_s086_4_repo_reads_every_open_issue_past_the_first_page_as_a_start` |
