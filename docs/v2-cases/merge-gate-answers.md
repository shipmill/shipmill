# The merge gate's answers

Spec 171's slice 6 (S-171-15): `domain.gate.patch`, `domain.gate.renumbering`, `domain.gate.same_spec`,
`ops.gate_thread`, `ops.gate_answer`, `ops.gate_vetoes`, `forge.gate_threads`,
`forge.maintainers` and `store.same_change`. `script pr-gate` moves in slice 8, so its old tests keep
their files and names and run the gate on these modules; this list holds what reads differently, and
the old fixes over the lines that moved. Whether a question is answered is slice 4a's rule
([answers-and-vetoes.md](answers-and-vetoes.md))

## Changed cases

| State | Before | Now | Test |
|---|---|---|---|
| A pull request that conflicts with its base, its ask answered at that head (#3152) | The answered ask was printed again beside the conflict | No ask; the verdict and the exit code stay the conflict's | `tests/test_s171_gate_answers.py::test_s171_15_an_answered_ask_is_not_asked_beside_a_conflict` |
| The approval of a spec whose ask also says its work is, or isn't, accepted, at a later head with the same spec (#3152) | Asked again, with no way to answer | Lifted by the answer that approved the spec | `tests/test_s171_gate_answers.py::test_s171_15_a_spec_approval_lifts_whatever_its_ask_says_of_the_work` |
| A spec's Issues or Verification filled in, or landed by its base, since the answer (#2967) | Asked again | The answer holds | `tests/test_s171_gate_answers.py::test_s171_15_a_section_filled_in_after_the_approval_lands_on_the_answer`, `tests/test_specs.py::test_1007_an_empty_or_placeholder_section_lands_on_the_answer` |
| A heading added, renamed or moved, or a criterion's line added, in or beside those sections since the answer (D-233) | An empty section or a section moved read as format; under Issues or Verification any change asked | Asks again | `tests/test_s171_gate_answers.py::test_s171_15_a_heading_or_a_criterion_beside_the_filled_sections_asks_again` |
| A decision the pull request claimed, landed by its base under another number (#3143) | Asked again | The answer holds while the title and every field are the same | `tests/test_s171_gate_answers.py::test_s171_15_a_decision_the_base_landed_reads_as_the_one_the_spec_claimed`, `tests/test_s171_gate_answers.py::test_s171_15_a_decision_landed_with_other_words_asks_again` |
| An issue labelled needs-decision whose newest relay its marker refuses (D-228) | The issue held nothing | The issue waits on its question | `tests/test_s171_gate_answers.py::test_s171_15_an_issue_waits_while_its_relay_is_not_counted` |

`specs same-approval` is worded anew when it exits 0: "the pull request's change is the same at ... as
at ...", since the sections it leaves out are no format

## Lost fixes

| Fix | Held by |
|---|---|
| #1199, words after a bare number hold the answer again | `tests/test_pr_gate.py::test_s055_5_the_newest_trusted_answer_is_read` |
| #1265, a claimed decision renumbered by a rebase | `tests/test_pr_gate.py::test_1265_a_claimed_decision_renumbered_by_a_rebase_is_still_covered` |
| #1309, a veto of a notify decision holds the merge | `tests/test_pr_gate.py::test_1309_a_veto_on_the_issue_the_pr_closes_blocks_the_merge` |
| #1311, the answer lifts an approved spec's edit | `tests/test_pr_gate.py::test_1311_the_maintainers_answer_lifts_the_approved_spec_ask` |
| #1330, a veto in a thread cut off at 100 comments | `tests/test_pr_gate.py::test_1330_a_veto_in_a_cut_off_thread_blocks_the_merge` |
| #1482, a relayed veto | `tests/test_pr_gate.py::test_1482_a_relayed_veto_naming_the_maintainer_blocks_the_merge` |
| #1569, a permission that can't be read stops the gate | `tests/test_vetoed.py::test_1569_a_relayed_veto_whose_permission_read_fails_stops_the_gate` |
| #1587, an answer carried over main's change alone | `tests/test_answer_carried_over.py::test_s055_20_a_conflict_only_rebase_carries_the_answer_over` |
| #1604, an issue's answer lifts no `files:` line | `tests/test_allowed_files.py::test_s085_14_an_issue_answer_before_the_pr_opened_lifts_no_files_line` |
| #1942, an issue's open question holds its pull request | `tests/test_pr_gate.py::test_1942_an_unanswered_question_on_a_named_issue_holds_the_pr` |
| #2074, a rebase git did by itself, main having changed the same file | `tests/test_answer_carried_over.py::test_s055_6_an_approved_spec_the_pr_edits_is_the_same_change_when_main_changed_it_elsewhere` |
| #2134, a file whose own change is the same keeps its answer | `tests/test_allowed_files.py::test_s085_14_a_commit_added_to_an_allowed_file_keeps_the_answer_on_the_unchanged_one` |
| #2265, pins moved to the plugin's version | `tests/test_answer_per_ask.py::test_s122_1_a_security_answer_carries_over_a_pin_moved_to_the_plugin_version` |
| #2389, a renumbered id main cites too | `tests/test_pr_gate.py::test_2389_a_line_of_mains_written_as_the_prs_is_mains_by_its_place` |
| #2625, a relay that names another comment | `tests/test_relay_names_question.py::test_2625_the_gate_skips_a_relay_naming_another_comment` |
| #2737, a repeat of an answered question | `tests/test_answered_question.py::test_2737_the_gate_reads_an_answered_ask_once` |
| #3088, main landed part of an approved spec | `tests/test_same_approval_landed_part.py::test_3088_the_same_text_after_main_landed_part_of_the_change_lands_on_the_answer` |
