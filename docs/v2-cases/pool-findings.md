# What a pool review finds

Spec 171's slice 21 (S-171-36): `domain.items` `pool_proposal`, `pool_text`, `pool_item`,
`pool_findings`, `pool_held`, `pool_record` and `pool_settle`, `domain.marks.pool_marks` and
`forge.pool_reads`. The commands moved in slice 22 (`pool_review.md`), and the old tests of the findings keep
their files and names; this list holds what reads differently, and the old fixes over the lines that
moved

## Changed cases

| Text or state | Before | Now | Test |
|---|---|---|---|
| A reference in the record of more than 18 digits | Read as an item | Refused, as `domain.grammar`'s NUMBER is everywhere else | `tests/test_s171_pool_findings.py::test_s171_36_changed_a_number_past_eighteen_digits_names_no_item_and_no_goal` |
| A goal id of more than 18 digits in a pull request's `Serves:` line | Read as a goal the direction doesn't hold | No goal | `tests/test_s171_pool_findings.py::test_s171_36_changed_a_number_past_eighteen_digits_names_no_item_and_no_goal` |
| A time without its zone, or no time, in a run comment's `Held:` line | Refused | Refused, in other words | `tests/test_s171_pool_findings.py::test_a_held_line_with_a_malformed_time_is_refused` |
| A fence indented by four spaces or more | A fence, its lines left out | Prose, by `domain.grammar`'s one fence pattern; the recorded pool has none that reads differently | `tests/test_s171_pool_findings.py::test_s171_36_changed_a_fence_is_the_grammars` |

## Lost fixes

| Fix | Held by |
|---|---|
| #2740, a case's line break that splits the record's line | `tests/test_pool.py::test_s145_5_a_case_with_a_carriage_return_is_refused_with_nothing_written` |
| #2844, a label compared with its case | `tests/test_label_name.py::test_s151_6_each_item_declaration_holds_its_labels_as_labels` |
| #3011, a legacy record or run read as the pool's | `tests/test_s160_pool_markers.py::test_s160_7_the_record_reader_skips_a_legacy_record_and_a_legacy_run` |
| #3037, a `Depends on` line or an outsider's pasted pair counted as a join | `tests/test_pool.py::test_s145_3_a_joined_pair_is_never_a_duplicate` |
| #3041, a long thread cut at its first page | `tests/test_s160_long_threads.py::test_3041_pool_reads_a_long_thread_back` |
| #3110, 50 comments read for every issue | `tests/test_3110_review_notes.py::test_3110_f4_the_pool_reads_a_small_first_page_and_pages_a_long_thread_back` |
| #3324, a self-found issue an open pull request closes listed as held | `tests/test_pool_held.py::test_s165_9_one_an_open_pull_request_closes_is_not_held_and_its_take_refuses` |
| #3324, a self-found issue an open pull request builds part of or specifies listed as held | `tests/test_pool_held.py::test_s165_9_one_an_open_pull_request_builds_part_of_or_specifies_is_not_held_and_its_take_refuses` |
| #3324, an unchanged run after the key was set or unset | `tests/test_pool_held.py::test_s165_13_setting_or_unsetting_the_key_is_no_unchanged_run` |
