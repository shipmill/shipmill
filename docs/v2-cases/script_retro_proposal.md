# `script retro proposal`

Moved in spec 169's slice 14 (S-169-25), beside [script_retro_findings.md](script_retro_findings.md). Its JSON is
one object with `ok`, `command`, `outcome` (`new`, `duplicate` or `full`), `title`, `duplicate` (the earlier
proposal, or null) and `waiting`; `--text` prints the line it printed. It exits as before: 1 for a duplicate and
for a full pool (S-077-8), 0 for a new proposal, and a malformed body or a file it can't read is the refusal
`BAD_ARGUMENTS`, exit 2, its message the fault and its fix "fix the body and check it again". A body naming a
section twice is that refusal too, where the old check printed it without the fix

## Cases

| Old test | Held by |
|---|---|
| `tests/test_retro.py::test_s077_6_a_malformed_body_exits_2_naming_its_fault_and_reads_nothing` | `tests/test_retro_findings.py::test_s077_6_a_malformed_body_is_refused_naming_its_fault_and_reads_nothing` |
| `tests/test_retro.py::test_s077_6_a_rule_of_200_characters_on_one_line_passes` | `tests/test_retro_findings.py::test_s077_6_a_rule_of_200_characters_on_one_line_passes` |
| `tests/test_retro.py::test_s077_7_a_check_place_needs_its_check_shown_failing_and_the_default_branch` | `tests/test_retro_findings.py::test_s077_7_a_check_place_needs_its_check_shown_failing_and_the_default_branch` |
| `tests/test_retro.py::test_s077_7_a_prose_body_needs_why_prose_and_none_of_the_check_sections` | `tests/test_retro_findings.py::test_s077_7_a_prose_body_needs_why_prose_and_none_of_the_check_sections` |
| `tests/test_retro.py::test_s077_8_a_rule_proposed_before_in_any_state_is_a_duplicate` | `tests/test_retro_findings.py::test_s077_8_a_rule_proposed_before_in_any_state_is_a_duplicate` |
| `tests/test_retro.py::test_s077_9_three_open_proposals_waiting_on_an_answer_hold_back_another` | `tests/test_retro_findings.py::test_s077_9_three_open_proposals_waiting_on_an_answer_hold_back_another` |
| `tests/test_retro.py::test_proposal_refuses_a_body_file_it_cant_read` | `tests/test_retro_findings.py::test_proposal_refuses_a_body_file_it_cant_read` |
| `tests/test_s160_pool_markers.py::test_s160_7_a_rule_proposals_body_file_is_read_as_it_will_be_filed` | `tests/test_s160_pool_markers.py::test_s160_7_a_rule_proposals_body_file_is_read_as_it_will_be_filed` |
| `tests/test_rule_proposal_docs.py::test_s077_10_the_template_has_the_six_sections_and_no_check` | `tests/test_rule_proposal_docs.py::test_s077_10_the_template_has_the_six_sections_and_no_check` |

## Lost fixes

| Fix | Held by |
|---|---|
| #3011, a rule proposal's body read as it will be filed, by its pair | `tests/test_s160_pool_markers.py::test_s160_7_a_rule_proposals_body_file_is_read_as_it_will_be_filed`, `tests/test_retro_findings.py::test_s077_6_a_malformed_body_is_refused_naming_its_fault_and_reads_nothing` |
| #1391 and #1280, the body checked before the retro files it | `tests/test_retro_findings.py::test_s077_7_a_check_place_needs_its_check_shown_failing_and_the_default_branch`, `tests/test_retro_findings.py::test_s077_9_three_open_proposals_waiting_on_an_answer_hold_back_another` |
