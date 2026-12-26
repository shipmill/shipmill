# The gate's listing: what the move to `domain` keeps

Spec 173 slice 15 (#3630) moves the rest of `src/shipmill/walk.py`, which is gone: the listing of
`gate --dry-run --walk` to `src/shipmill/domain/gate/listing.py`, a tick's items to
`src/shipmill/domain/gate/tick_items.py`, and the listing's text to `src/shipmill/views/gate.py`. What it read
an item by moves whole, `item_status.py` to `src/shipmill/domain/gate/` and `item_links.py` to
`src/shipmill/domain/items/`. It moves no command, so there is no old test to strike

## Cases

| Case | Held by |
|---|---|
| The listing's JSON, both text views and a tick's items equal the last release's, for every walk status, with the verdicts read, refused or missing | `tests/test_s173_listing.py::test_s173_20_the_listing_and_a_ticks_items_equal_the_last_releases`, `tests/test_s173_listing.py::test_s173_20_the_cases_reach_every_walk_status_and_both_views` |
| The verdicts are one read of `script pr-gate`, with the tick's read identity, no park, no wait and no fact kept | `tests/test_s141_listing.py::test_s141_5_the_verdicts_are_one_read_without_park_or_wait` |
| That read keeps each verdict and writes no items row | `tests/test_s159_verdict_store.py::test_s159_5_the_listings_run_records_every_verdict_and_writes_no_items_row` |
| A refusal, a gh that fails and a system error leave every verdict unread, in the words the child's exit gave | `tests/test_s141_listing.py::test_s141_5_a_read_that_judges_nothing_leaves_every_verdict_unread` |

## Changed cases

| Change | Held by |
|---|---|
| The dry run starts no child for its verdicts | `tests/test_s173_listing.py::test_s173_20_the_verdicts_are_pr_gates_own_read_and_no_module_starts_it_in_a_child` |
| A fault in the merge gate's own code, which the child's exit 1 turned into unread verdicts, now fails the dry run with its traceback: no rule of the repo lets a caller catch every exception | `tests/test_s141_listing.py::test_s173_20_a_fault_of_the_gates_own_code_is_not_hidden` |
| The listing takes the roles its readings were read with, not the flags that name them, so `domain` reads no flag | `tests/test_s141_listing.py::test_s141_1_the_listing_prints_schema_first_and_one_record_per_open_item` |

## Lost fixes

Each commit on `walk.py` that says it fixed something is in the list of [gate.md](gate.md), with its case
