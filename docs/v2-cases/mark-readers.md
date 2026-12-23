# The mark readers: what the lift into `domain` keeps

Spec 169 slice 4a (#3403) moves nine modules into `domain/` under their own names: `agent_marker`,
`command_marks`, `item_marks`, `plan_marks`, `plan_rule`, `question_family`, `readings`,
`thread_marks` and `verdicts`. It moves no command, so there is no old test to strike: every test
written before the lift stays, and reaches the reader by its old name, which is the same object
(`tests/test_s169_mark_readers.py::test_s169_37_the_reader_is_the_domains_and_imported_back`)

## Changed cases

None: no text is read differently. Before the merge the old and the new readers were run on the 2,271
texts the tests hand the codec and on 13,620 broken copies of them (cut short, a character lost, a
marker never closed, quoted, doubled), and on 7,944 items built from those: each of the 92 functions
run gave the same answers and the same refusals

## Lost fixes

The fixes in `git log` over the nine modules, each with the test that holds it after the lift

| Fix | Held by |
|---|---|
| #797, a body `shipmill gh` creates carries the agent marker | `tests/test_agent_marker.py::test_s050_1_a_create_hands_gh_one_marked_body` |
| #798, an edit keeps the marker as its record has it | `tests/test_agent_marker.py::test_s050_3_an_edit_never_marks_a_persons_record_nor_unmarks_an_agents` |
| #2934, a relay names any login GitHub serves | `tests/test_2934_review_leftovers.py::test_a_relay_by_any_login_github_serves_names_it` |
| #2934, a revert marker naming pull request 0 is no revert | `tests/test_2934_review_leftovers.py::test_a_revert_marker_naming_pull_request_0_is_no_revert` |
| #2982, a send-back is an edit whatever its reason says | `tests/test_s160_plan_markers.py::test_s160_31_a_send_back_is_an_edit_whatever_its_reason_says` |
| #3017, a reading a person pasted counts for nothing where the App is set | `tests/test_s160_body_readers.py::test_s160_a_reading_a_person_pasted_counts_for_nothing_where_the_app_is_set` |
| #3037, a pair pasted into a person's body holds nothing | `tests/test_s160_issue_depends.py::test_s160_23_a_pair_pasted_into_a_persons_body_holds_nothing` |
| #3276, a reader sees through the call pair a marked write ends with | `tests/test_s166_forge_spawns.py::test_s166_29_readers_see_through_the_call_pair` |
| #3299, an author's trust reads alike whichever token asks | `tests/test_3299_trust_by_write_access.py::test_3299_one_author_read_member_by_one_token_and_none_by_another_is_trusted_alike` |
