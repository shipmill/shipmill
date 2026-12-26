# The three text readers: changed cases

Spec 169 slice 3 (#3357) writes one reader each for closing keywords, the `## Plan` section and the
direction. It moves no command and switches no old reader, so nothing reads differently yet. This
page lists each text a new reader reads differently from the old one it replaces, with the test that
holds it. The slice or phase that switches a reader copies its rows into its own case list

## Closing keywords: `domain.closing`

D-79 stands: `commit_closes` is the merge gate's reading, `line_closes` that of `state triage` and
`script shipped`, `title_closes` the title's. On every other text each reads what the old one reads
(`tests/test_s169_closing.py::test_s169_11_the_readings_are_todays_on_the_same_texts`)

| Text | Today | New | Switches in | Test |
|---|---|---|---|---|
| `Fixes #0`, `Fixes #00`, in any reference form | The gate, `script shipped` and the title read issue 0 | Names nothing | 4.1 slices 7 to 9; the gate in 4.2 | `tests/test_s169_closing.py::test_s169_11_changed_zero_names_nothing` |
| `Fixes #` and more than 18 digits, or digits of another script | `script shipped` and the title read the number; the gate reads none | Names nothing | 4.1 slices 7 to 9 | `tests/test_s169_closing.py::test_s169_11_changed_a_number_off_the_grammar_names_nothing` |
| `Fixes #` and more than 4,300 digits | `script shipped` and the title raise `ValueError` | Names nothing | 4.1 slices 7 to 9 | `tests/test_s169_closing.py::test_s169_11_changed_a_number_int_refuses_no_longer_raises` |
| `Fixes #09` at the start of a line | Until slice 7 `state triage` looked for `#9` as written and found none, so an issue 9 closed by that commit read `SUSPECT_CLOSE`; the gate, `script shipped` and the title read 9 | All read 9 | 4.1 slice 7 | `tests/test_s169_closing.py::test_s169_11_changed_a_leading_zero_for_state_triage` |

The credit's reading of a pull request's body before it is sent is the fourth, `body_closes`
(D-227); its cases are in [credit-origin.md](credit-origin.md)

## The `## Plan` section: `domain.plan_section`

The rule is the gate's: CommonMark's headings and fences, a section up to the next level-one or
level-two heading, and two plans are none. A field in a fence inside the plan is still a field

| Text | Today | New | Switches in | Test |
|---|---|---|---|---|
| `## Plan ##`, or two spaces after the opening `##` | `script metrics` finds no plan | A plan | 4.1 slice 12 | `tests/test_metrics.py::test_s169_23_a_plans_paths_are_read_as_the_gate_reads_its_fields` |
| The heading indented by four spaces | `script metrics` reads a plan | None: it is code | 4.1 slice 12 | `tests/test_metrics.py::test_s169_23_a_plans_paths_are_read_as_the_gate_reads_its_fields` |
| A plan in a fence inside a longer fence | `script metrics` reads the quoted plan | None | 4.1 slice 12 | `tests/test_metrics.py::test_s169_23_a_plans_paths_are_read_as_the_gate_reads_its_fields` |
| A plan after a longer fence that quotes a shorter one | `script metrics` finds none | The plan | 4.1 slice 12 | `tests/test_metrics.py::test_s169_23_a_plans_paths_are_read_as_the_gate_reads_its_fields` |
| `Files:` in a fence inside the plan | `script metrics` and `script test-proof` skip it | Read, as the gate does | 4.1 slice 12, 4.5 | `tests/test_metrics.py::test_s169_23_a_plans_paths_are_read_as_the_gate_reads_its_fields`, `tests/test_s169_plan_section.py::test_s169_12_changed_a_fenced_field_for_test_proof` |
| `+ Files:`, a `+` bullet | `script metrics` reads it | Not a field, as in the gate | 4.1 slice 12 | `tests/test_metrics.py::test_s169_23_a_plans_paths_are_read_as_the_gate_reads_its_fields` |
| Two `## Plan` sections | `state intake` and `script test-proof` read both | None | 4.1 slice 15, 4.5 | `tests/test_s169_plan_section.py::test_s169_12_changed_two_plans_for_intake_and_test_proof` |
| A line of code spans written with three backticks, or a fence's line with text after it inside a fence | Every reader takes the first as a fence's start and the second as its end, so a plan GitHub shows is missed and one it shows as quoted is read | As CommonMark reads both, since no plan is read in a fence (S-169-12) | 4.1 slices 12, 13 and 15; the gate in 4.2; `script test-proof` in 4.5 | `tests/test_s169_plan_section.py::test_s169_12_changed_a_fence_is_commonmarks` |

## A REVIEW.md's sections: `policy.rubric`

`review check`, `review show` and the edits split the file with `domain.items.plan_section.sections`, as
the merge gate does for its Protected areas since 4.2 (#3541)

| Text | Before | New | Switched in | Test |
|---|---|---|---|---|
| `## Protected areas ##`, a line of code spans written with three backticks, a fence's line with text after it, or a fence in a longer one | `review check` split it by a rule of its own | As CommonMark, and as the gate, reads it | 4.5 slice 1 | `tests/test_s175_line_files.py::test_s175_2_check_and_the_merge_gate_read_the_same_areas` |

## The direction: `policy.direction`

The rule is `product check`'s, every break named by its file, its line and the rule. Slice 3 held the
two readers to the same breaks on every other text, line by line; since slice 23 `product check`
reads with this one too, so there is no second reader to compare

| Text | Today | New | Switches in | Test |
|---|---|---|---|---|
| An id of more than 18 digits | `product check` reads it, and raises `ValueError` past 4,300 | Not an item | 4.1 slice 23 | `tests/test_s169_direction.py::test_s169_13_changed_an_id_past_18_digits_is_no_item` |
| A stray line under Goals, or a wrong prefix | `script specs` passes it; the gate stops at the first, as `script plans` did | Refused, with every other break | `script plans` in 4.1 slice 16, the gate in 4.2, `script specs` in 4.5 | `tests/test_s169_direction.py::test_s169_13_changed_the_looser_readers_pass_what_is_refused` |
| An id used twice, a missing section, `## Goals ##`, or a heading in a fence under Mission | The gate and `script specs` pass each, as `script plans` did | Refused | The same | `tests/test_s169_direction.py::test_s169_13_changed_the_looser_readers_pass_what_is_refused` |
