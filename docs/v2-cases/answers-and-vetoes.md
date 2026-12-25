# The one rule for an answer and a veto: what the readers read differently

Spec 171 slice 4a (#3514) puts whether a needs-decision question is answered in one function,
`domain.items.answers.answer`. `state triage`, `items show`, `state upstream`, the watch and the
fleet's queue ask it through `domain/items/item_rules.py`; the merge gate, still in
`scripts/pr_gate.py` until slice 6, through `domain/measures/thread_answers.py`. It moves no command,
so no old test is struck: five tests that called a helper this slice deletes ask the same through what
replaced it

## Changed cases

| Thread, the label on | Read before | Reads now | Test |
|---|---|---|---|
| A person's reading that names another question | DECIDED | NEEDS_DECISION | `tests/test_s171_one_answer.py::test_s171_46_every_reader_reads_a_question_answered_alike` |
| A person's answer, then a relay of another question or in no maintainer's name | by the newest of the two | DECIDED, by the person's | `tests/test_s171_one_answer.py::test_s171_46_every_reader_reads_a_question_answered_alike` |
| A relay that counts, the label not taken off yet | NEEDS_DECISION | DECIDED, as the merge gate counts it | `tests/test_relayed_answer.py::test_s171_46_a_relay_that_counts_answers_an_issue_with_the_label_still_on` |
| A repeat of an answered question, read from its text | NEEDS_DECISION | DECIDED while D-182's conditions hold | `tests/test_s171_one_answer.py::test_s171_46_a_repeat_is_answered_while_d_182s_conditions_hold` |

| Thread, the label off | Read before | Reads now | Test |
|---|---|---|---|
| A relay of another question or in no maintainer's name, no other answer | DECIDED, relayed | RELAY_REFUSED | `tests/test_s171_one_answer.py::test_s171_46_a_relay_left_with_the_label_off_is_taken_up_or_asked_again` |
| The same after a relay that counts | DECIDED, by the skipped one | DECIDED, by the one that counts | `tests/test_s171_one_answer.py::test_s171_46_a_relay_left_with_the_label_off_is_taken_up_or_asked_again` |

| A maintainer's text that quotes an agent's line, the App set | Read before | Reads now | Test |
|---|---|---|---|
| A veto, for the reads of a text and for the merge gate | no veto | a veto, as the facts read it | `tests/test_s171_one_answer.py::test_s171_47_a_veto_counts_alike_for_the_triage_read_and_the_merge_gate` |
| A veto no session has read yet, on a closed issue | nothing | VETOED, noted as unread (amends S-050-9) | `tests/test_agent_marker_readers.py::test_s050_9_s171_47_a_closed_decided_issue_reports_a_veto_quoting_the_marker_and_no_deleted_authors` |
| A veto no session has read yet, on a spec decided at `notify` | the window ends as if there were none | the window holds until it is read | `tests/test_triage_veto_window.py::test_s171_47_a_veto_quoting_the_agent_marker_holds_the_window_until_it_is_read` |

A run given no `--role`, or one whose maintainer role lists a team alone, can't check whom a relay
names, so it takes the App's word for an answer
(`tests/test_s171_one_answer.py::test_s171_46_with_no_roles_given_the_apps_relay_is_taken_at_its_word`)
and, as before, reads no relay as a veto

## Lost fixes

| Fix | Held by |
|---|---|
| #309, an answer linking an open issue reads DECIDED, not BLOCKED | `tests/test_needs_decision.py::test_309_an_answer_linking_an_open_issue_reads_decided_not_blocked` |
| #1302, a refused relay with the label off is asked again | `tests/test_relayed_answer.py::test_1302_a_question_asked_again_after_a_refused_relay_reads_needs_decision` |
| #1331, the label comes off after a relay counted or not | `tests/test_decision_label.py::test_1331_adding_and_removing_after_an_uncounted_relay_names_both` |
| #1482, a relayed veto counts for the maintainer it names alone | `tests/test_vetoed.py::test_1482_a_relay_out_of_d_103_is_no_veto` |
| #1569, a permission is read only for a relay that may count | `tests/test_vetoed.py::test_1569_a_relay_that_is_no_veto_reads_no_permission_so_a_failing_read_never_stops_it` |
| #2455, a closed issue's question reads as an open one's | `tests/test_closed_needs_decision.py::test_2455_a_trusted_reply_to_a_closed_issue_s_question_reads_decided` |
| #2737, an answered ask is asked once | `tests/test_answered_question.py::test_2737_the_gate_reads_an_answered_ask_once` |
| #3382, a relayed veto reads as a typed one | `tests/test_vetoed.py::test_3382_a_relayed_veto_gives_the_row_a_typed_one_gives_open_and_merged` |
| #3386, a withdrawn question asks nothing | `tests/test_s158_triage_facts.py::test_3386_a_withdrawn_question_is_gone_for_the_gate`, `tests/test_s158_pull_rows.py::test_3386_a_withdrawn_question_is_gone_for_the_watch` |
