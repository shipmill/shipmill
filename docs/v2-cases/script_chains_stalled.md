# `script chains stalled`

Moved in spec 171's slice 9 (S-171-21). Its walk is [`show`](script_chains_show.md)'s, whose page lists the reader's cases and fixes. The JSON is one
object with `ok`, `command`, `outcome`, `days`, `rows` and `notes`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_chain_views.py::test_s086_5_stalled_prints_heads_idle_7_days_or_more_never_items_or_a_cycle_and_exits_1` | `tests/test_chain_views.py::test_s086_5_stalled_prints_heads_idle_7_days_or_more_never_items_or_a_cycle_and_exits_1` |
| `tests/test_chain_views.py::test_s086_5_stalled_orders_by_held_then_the_longest_idle` | `tests/test_chain_views.py::test_s086_5_stalled_orders_by_held_then_the_longest_idle` |
| `tests/test_chain_views.py::test_s086_5_stalled_exits_0_without_a_row_and_2_on_days_below_1` | `tests/test_chain_views.py::test_s086_5_stalled_exits_0_without_a_row_and_2_on_days_below_1` |
| `tests/test_chain_views.py::test_s086_7_the_views_make_only_reads_through_gh` | `tests/test_chain_views.py::test_s086_7_the_views_make_only_reads_through_gh` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1575, the heads idle a week (S-086-5) | `tests/test_chain_views.py::test_s086_5_stalled_prints_heads_idle_7_days_or_more_never_items_or_a_cycle_and_exits_1` |
