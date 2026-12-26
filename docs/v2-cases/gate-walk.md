# The gate's walk: what the move to `reconcile` keeps

Spec 173 slice 14 (#3629) moves the walk of `src/shipmill/walk.py` to `src/shipmill/reconcile/walk.py`, its
rules to `src/shipmill/domain/gate/` (`walk_order.py`, `hands.py`, `walked.py`, `row_lists.py`, and the sweep
clock in `walk_records.py`), and what `src/shipmill/findings.py` read of a row to `row_lists.py`. The listing
moved after it, in slice 15 ([gate-listing.md](gate-listing.md)). It moves no command, so there is no old test to strike

## Cases

| Case | Held by |
|---|---|
| Each whole-tick, `tick_walk` and `walk` case hands the same item of the same tier, with the same hands, claims and held candidates: `tests/tick_cases.py` compares every call with `tests/golden/gate/`, no record of which changed | `tests/test_gate_walk.py::test_s046_14_a_handed_item_gives_way_and_every_item_handed_is_unchanged`, `tests/test_s173_golden.py::test_s173_1_a_run_that_differs_fails_naming_the_case_and_the_field` |
| The walk takes one typed input and a typed trace | `tests/test_s173_walk.py::test_s173_19_the_walks_inputs_and_trace_are_typed` |
| Tiers 5 and 7 come from the sweep, the others from their own read | `tests/test_s173_walk.py::test_s173_19_the_walk_reads_only_the_five_tiers_and_takes_the_rest_from_the_sweep` |
| One module declares the tiers and one the swept rows | `tests/test_s173_walk.py::test_s173_19_one_module_holds_the_tiers_and_the_swept_rows` |

## Changed cases

No answer changes. Four things are written differently inside:

| Change | Held by |
|---|---|
| The walk's kinds are made from the watch's `TIERS`, less the rows a tier only reports, in place of a second table | `tests/test_s173_walk.py::test_s173_19_the_walk_takes_each_tiers_rows_in_the_watchs_order_less_the_ones_it_only_reports` |
| The handed list is one class, `gate_records.Handed`, where the walk had a subclass; its file is read and written by `store.gate_records` alone | `tests/test_s169_gate_records.py::test_s169_21_the_handed_list_reads_and_writes_as_the_previous_release_did` |
| A hand's session is a `GateSession` and a waiting issue's state a `StateName`, each a `str`, so every file and line reads as before | `tests/test_s169_gate_records.py::test_s169_21_a_gate_writes_the_files_the_previous_release_wrote` |
| `parse_findings`, which no code of the package has called since spec 148, is a helper of the tests, `tests/watch_lines.py` | `tests/test_gate.py::test_the_gate_reads_the_rows_watch_state_prints` |

## Lost fixes

Each commit on `walk.py` that says it fixed something is in the list of [gate.md](gate.md), with its case
