# The start predicate: what the move to `domain/gate` keeps

Spec 173 slice 10 (#3625) moves `src/shipmill/start.py` to `src/shipmill/domain/gate/start.py`,
`src/shipmill/item_records.py` into `domain/gate/triage_line.py`, and the item identity of
`src/shipmill/walk.py`, with the fingerprint of `src/shipmill/findings.py`, to
`domain/gate/item_identity.py`. It moves no command, so there is no old test to strike

## Cases

The published wheel of 0.415.1 answered the cases of `tests/fixtures/start_predicate/write.py`, and
`expected.json` beside it keeps the answers

| Case | Held by |
|---|---|
| 16 holds under 10 sets of facts, each pair of them under 3, and no hold: the clauses in order with reason, clears and item, the take, and the walk's reason, holder and item | `tests/test_s173_start.py::test_s173_14_the_predicate_the_take_and_the_walks_reading_answer_each_case_as_before` |
| A start record of every hold is read and printed back, and each malformed one is refused in the same words | `tests/test_s173_start.py::test_s173_14_a_start_record_is_parsed_or_refused_in_the_same_words` |
| An item's key, subjects, claims, stack bases, cut and hand keys | `tests/test_s173_start.py::test_s173_14_an_items_key_subjects_and_cut_are_as_before` |
| What an issue's state note waits on, and which branch a stack may name | `tests/test_s173_start.py::test_s173_14_an_issues_waits_and_a_stacks_branch_are_read_as_before` |
| One module declares the predicate and one the parse, and the walk and `ops.item_answer` import both | `tests/test_s173_start.py::test_s173_14_one_module_declares_the_predicate_and_one_the_records_parse` |

## Changed cases

No answer changes. Two things are written differently inside:

| Change | Held by |
|---|---|
| A hold's holder is a `Holder`: a blocker, spec or revert on an item of the same repo, whose holder was that item's reference as text, is `nobody` with the item in `on`. A stack's is still the maintainer, so its reading names no item, as before | `tests/test_s173_start.py::test_s173_14_a_hold_goes_through_its_item_only_when_nobody_holds_it_by_itself` |
| The watch reads a record by the one parse too, and refuses a malformed one in its own words, as before | `tests/test_watch_state_start.py::test_s130_11_a_malformed_record_is_refused` |

## Lost fixes

| Fix | Held by |
|---|---|
| #3119, a list of linked pull requests read as what clears an issue | `tests/test_s162_take.py::test_s162_12_an_issue_in_progress_clears_by_its_open_pull_request_merging` |
| #2947, an issue held on an open pull request or on a target that reads unknown | `tests/test_s158_items_show_parity.py::test_s158_14_an_issue_held_on_an_open_pull_request_chains_through_its_row`, `tests/test_s173_start.py::test_s173_14_an_issues_waits_and_a_stacks_branch_are_read_as_before` |
| #1643, a request grouped into an opportunity waits on it | `tests/test_status_records.py::test_s094_6_a_request_waits_on_its_opportunity_and_accepts_nothing` |
| #3383, a queued pull request is claimed by the number its row names | `tests/test_s173_start.py::test_s173_14_an_items_key_subjects_and_cut_are_as_before` |
| #2657, a fork's head or an unsafe branch is no stack base | `tests/test_start.py::test_s130_6_a_fork_pull_request_is_never_a_stack_base`, `tests/test_start.py::test_s130_6_a_base_whose_head_branch_is_unread_or_unsafe_is_no_stack` |
