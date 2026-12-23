# The triage rules: what the lift into `domain` keeps

Spec 169 slice 4 (#3359) moves the triage rules and the state table to `domain/item_rules.py`, and what
they read of an item's text and people from `forge/item_facts.py` to `domain/item_text.py`. It moves
no command, so there is no old test to strike: every test written before the lift stays, and reaches a
rule by its old name, which is the same object
(`tests/test_s169_item_rules.py::test_s169_14_the_rules_and_the_state_table_are_domains`)

## Changed cases

None: no issue and no pull request reads differently. Before the merge every call the old tests make of
a rule, up to 2,500 a function, was recorded and run on the old and the new code: 155,563 calls and
466,689 copies of them with a random part broken (a text cut or doubled, a key or a comment lost, a
time moved, a value of another type). The 227 functions gave the same answers and the same refusals.
So did the triage read of this repository, run by both at once: the same 242 lines

One signature changes: `domain` reads no clock, so `classify_open` requires `now` there. The triage
read keeps its own `classify_open`, which gives the clock's time to a caller that names none
(`tests/test_s169_item_rules.py::test_s169_14_the_rule_takes_its_time_and_the_read_gives_it`)

## Lost fixes

The fixes in `git log` over `item_rules.py`, `item_facts.py`, `forge/item_facts.py` and
`triage_states.py`, each with the test that holds it after the lift. Before #3114 the rules stood in
`state/triage.py`, whose log is owed by the slices that move the triage read, 7 and 8

| Fix | Held by |
|---|---|
| #2432, an open issue's bucket comes from its state's row, not a second list | `tests/test_state_table_package.py::test_s127_7_every_open_states_bucket_is_the_one_it_read_on_main` |
| #2773, one holder rule for an item and its chain | `tests/test_domain_model.py::test_s146_3_own_holder_placed_and_carrier_give_holder_link_and_chain_end` |
| #3113, the cache reads an item without the triage read's script module | `tests/test_item_facts_imports.py::test_3113_the_cache_path_imports_no_triage_read` |
| #3114, a time the rules refuse raises, and the triage read exits 2 on it | `tests/test_item_rules_boundary.py::test_3114_a_time_the_rules_refuse_raises_and_does_not_exit`, `tests/test_item_rules_boundary.py::test_3114_the_triage_read_fails_on_it_as_before` |
| #3173, sub-issues and blockers past 50 are read and counted | `tests/test_s158_item_cache.py::test_3173_sub_issues_and_blockers_past_fifty_are_paged_and_counted` |
| #3176 and #3186, a parent never stacks on its own open sub-issue | `tests/test_s161_items_show.py::test_3176_a_parents_open_sub_issue_is_never_its_stack_base` |
| #3192, `items show N` derives each item once | `tests/test_3192_derive_once.py::test_3192_items_show_n_derives_each_item_once` |
| #3299, an author with write access is trusted whichever token asks | `tests/test_3299_trust_by_write_access.py::test_3299_one_author_read_member_by_one_token_and_none_by_another_is_trusted_alike` |
| #3323, an issue shipmill found itself is held until the maintainer's +1 | `tests/test_s165_self_found_hold.py::test_s165_3_each_held_state_reads_blocked`, `tests/test_s165_self_found_hold.py::test_s165_5_a_plus_one_by_the_maintainer_reads_as_before` |
| #3344, a pull request linked past the first 50 timeline events is read | `tests/test_s158_item_cache.py::test_3344_a_pull_request_linked_past_the_first_fifty_events_is_read` |
| #3382, a relayed veto reads as a typed one | `tests/test_vetoed.py::test_3382_a_relayed_veto_gives_the_row_a_typed_one_gives_open_and_merged` |
| #3384, a maintainer's unread answer on a pull request goes to a session | `tests/test_s158_pull_rows.py::test_3384_an_unread_answer_leaves_the_maintainers_row_for_a_session` |
| #3386, a withdrawn question asks nothing of the watch or the gate | `tests/test_s158_pull_rows.py::test_3386_a_withdrawn_question_is_gone_for_the_watch`, `tests/test_s158_triage_facts.py::test_3386_a_withdrawn_question_is_gone_for_the_gate` |
| #3387, a part of a project no reader could read is open | `tests/test_s158_triage_context.py::test_3387_a_part_no_reader_could_read_is_open` |
| #3388, a project check's wait holds it without the text-wait label too | `tests/test_s158_triage_context.py::test_3388_a_project_checks_wait_holds_it_with_and_without_the_label` |
